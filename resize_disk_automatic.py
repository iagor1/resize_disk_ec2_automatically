import argparse
import sys
import boto3
from botocore.exceptions import ClientError
import requests
import json
import logging
import os
import time


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    stream=sys.stdout
)
logger = logging.getLogger(__name__)


def get_list_names(filename: str):
    """
    Read file with list of names

    Args:
       filename: The path to the file containing Names

    
    Returns:
        list: List of names
    """
    with open(filename) as f:
      list_userids = f.read().strip().replace('\t', "").replace(" ", "").splitlines()
    f.close()
    return list_userids

def get_available_regions() -> list[str]:
    """
    List AWS regions used

    Returns:
        list: List of AWS regions
    """
    regions = [
        "us-east-1",
        "us-west-2",
        "us-east-2",
        "us-west-1",
        "sa-east-1",
        "eu-north-1",
        "eu-west-3",
        "eu-west-2",
        "eu-west-1",
        "eu-central-1"
        ]

    return regions

def parse_arguments():
    """
    Parse command line arguments.
    
    Returns:
        argparse.Namespace: Parsed arguments
    """
    parser = argparse.ArgumentParser(
        description='Automatically resize AWS EBS volumes for instances with specified Names',
        usage="python3 resize-disk-automatic.py --file <file_path> --increase-size <size_in_gb> --profile <aws_profile> --dry-run"
        
    )
    
    parser.add_argument(
        '--file',
        '-f',
        type=str,
        default='list-names.txt',
        help='Path to file containing Names (default: list-names.txt)'
    )
    
    parser.add_argument(
        '--increase-size',
        '-s',
        type=int,
        default=10,
        help='Size in GB to increase the volume (default: 10)'
    )
    
    parser.add_argument(
        '--profile',
        '-p',
        type=str,
        default='default',
        help='AWS profile name to use (default: default)',
        required=False
    )
    
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Perform a dry run without making actual changes',
        required=False
    )
    
    return parser.parse_args()

def get_instance_by_name(name: str, ec2_client):
        """
        Find an instance by Name tag.

        Args:
            name: The Name tag value to search for
            ec2_client: Boto3 EC2 client

        Returns:
            str: Instance ID if found, None otherwise
        """
        try:
            response = ec2_client.describe_instances(
                Filters=[
                    {'Name': 'tag:Name', 'Values': [name]}
                ]
            )

            for reservation in response['Reservations']:
                for instance in reservation['Instances']:
                    instance_id = instance['InstanceId']
                    logger.info(f"Found instance {instance_id} with Name: {name}")
                    return instance_id
            return None

        
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
            return None
def get_disk_id_by_instance_id(instance_id: str, ec2_client):
        """
        Find a disk by instance ID.

        Args:
            instance_id: The instance ID to search for
            ec2_client: Boto3 EC2 client

        Returns:
            str: Volume ID if found, None otherwise
        """
        try:
            logger.info(f"Searching for disk id")
            response = ec2_client.describe_instances(InstanceIds=[instance_id])
            disk_id = response["Reservations"][0]['Instances'][0]['BlockDeviceMappings'][0]['Ebs']['VolumeId']
            logger.info(f"Found disk {disk_id} for instance ID: {instance_id}")
            return disk_id


        except ClientError as e:
            if e.response['Error']['Code'] == 'InvalidInstanceID.NotFound':
                return None
            logger.error(f"Error searching for disk id {disk_id}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error: {e}")
            return None

def modify_volume_size(volume_id: str, new_size: int, ec2_client, dry_run: bool):
    """
    Modifies the size of an EBS volume.

    Args:
        volume_id: The ID of the volume to modify
        new_size: The new size in GiB
        dry_run: If set True doesn't change anything
        ec2_client: Boto3 EC2 client

    Returns:
        bool: True if modification was successful, False otherwise
    """
    try:
        logger.info(f"Modifying volume {volume_id} to {new_size} GiB")
        modify_volume_response = ec2_client.modify_volume(
            VolumeId=volume_id,
            Size=new_size,
            DryRun=dry_run
        )
        
        return True
    except ClientError as e:
        logger.error(f"Error modifying volume {volume_id}: {e}")
        return False
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        return False

def get_volume_info(volume_id: str, ec2_client):
    """
    Get information about an EBS volume including current size.

    Args:
        volume_id: The ID of the volume
        ec2_client: Boto3 EC2 client

    Returns:
        int: Volume Size in GiB
    """
    try:
        logger.info(f"Getting info for volume {volume_id}")
        response = ec2_client.describe_volumes(VolumeIds=[volume_id])
        volume = response['Volumes'][0]
        
        volume_info = volume['Size']
        
        logger.info(f"Volume {volume_id}: Current Size {volume_info} GB")
        return volume_info
        
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
        return None


def write_log_to_file():
    """
    Configure logging to write to a file in the logs directory.
    Creates the logs directory if it doesn't exist.
    Log filename format: DD-MM-YYYY-XXhrs-XXmin.log
    """
    from datetime import datetime
    
    # Get the directory of the current script
    script_dir = os.path.dirname(os.path.abspath(__file__))
    logs_dir = os.path.join(script_dir, 'logs')
    
    # Create logs directory if it doesn't exist
    if not os.path.exists(logs_dir):
        os.makedirs(logs_dir)
        logger.info(f"Created logs directory at {logs_dir}")
    
    # Generate log filename with date and time
    now = datetime.now()
    log_filename = now.strftime("%d-%m-%Y-%Hhrs-%Mmin.log")
    log_filepath = os.path.join(logs_dir, log_filename)
    
    # Add file handler to logger
    file_handler = logging.FileHandler(log_filepath)
    file_handler.setLevel(logging.INFO)
    file_formatter = logging.Formatter('%(asctime)s - %(levelname)s - %(message)s')
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)
    
    logger.info(f"Log file created at {log_filepath}")
def main():
    write_log_to_file()
    data_list = []
    args = parse_arguments()
    profile = args.profile
    file = args.file
    size_to_increase = args.increase_size
    dry_run = args.dry_run
    list_names = get_list_names(file)
    all_regions = get_available_regions()
    session = boto3.Session(profile_name=profile)
    successful_operations = 0
    successful_names = []

    if dry_run:
        logger.warning("Dry run mode enabled. No changes will be made.")
    else:
        logger.warning("Dry run mode disabled! Changes will be applied.")

    for name in list_names:
        user_data = {
            'Name': None,
            'InstanceID': None,
            'DiskID': None,
            'Region': None,
            'CurrentSize': None,
            'NewSize': None,

        }
        user_data['Name'] = name
        found = False
        for region in all_regions:
            if found:
                break
            logger.info(f"Searching in region {region}")
            ec2 = session.client('ec2', region_name=region)
            instance_id = get_instance_by_name(name=name, ec2_client=ec2)

            if instance_id is not None: 
                user_data['InstanceID'] = instance_id
                user_data['Region'] = region
                found = True
        if instance_id is None:
            logger.error(f"Instance with Name {name} not found in any region.")
            continue
        ec2 = session.client('ec2', region_name=user_data['Region'])
        disk_id = get_disk_id_by_instance_id(instance_id=user_data['InstanceID'], ec2_client=ec2)
        if disk_id is not None:
            user_data['DiskID'] = disk_id

            volume_size = get_volume_info(volume_id=disk_id, ec2_client=ec2)
            if volume_size is not None:
                user_data['CurrentSize'] = volume_size
                user_data['NewSize'] = volume_size + size_to_increase
        data_list.append(user_data)

    for data in data_list:
        ec2 = session.client('ec2', region_name=data['Region'])
        if data['DiskID'] and data['NewSize'] is not None:
            logger.info("Now performing volume modifications...")
            logger.info(f"Modifying volume of {data['DiskID']} for name {data['Name']} from {data['CurrentSize']}GB to {data['NewSize']}GB")
            volume_modification = modify_volume_size(volume_id=data['DiskID'], new_size=data['NewSize'], ec2_client=ec2, dry_run=dry_run)
            if volume_modification:
                successful_operations += 1
                successful_names.append(data['Name'])
        else:
            logger.error(f"Skipping modification for name {data['Name']} due to missing DiskID or NewSize")

    logger.info(f"debug: {successful_names}")


if __name__ == '__main__':
    main()